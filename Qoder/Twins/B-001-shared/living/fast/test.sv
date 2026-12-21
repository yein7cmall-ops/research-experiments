`timescale 1ns/1ps
module test;
 reg clk=0,rst=1,start=0;always #5 clk=~clk;
 reg [7:0] op;reg [255:0] payload;reg [6:0] idx;wire done;wire [47:0] word;
 learn dut(clk,rst,start,op,payload,32'd0,1'b0,idx,done,word);
 integer fd,out,i,pages=0;
 initial begin
  fd=$fopen("commands.in","r");out=$fopen("sim.hex","w");if(!fd||!out)$fatal(1,"file");
  repeat(5)@(negedge clk);rst=0;
  while($fscanf(fd,"%h %h\n",op,payload)==2)begin
   for(i=0;i<128;i=i+1)begin
    idx=i;start=1;@(negedge clk);start=0;while(!done)@(negedge clk);
    if(^word===1'bx||(i==0&&word[47:40]!=8'h46))$fatal(1,"bad page %0d word %0d: %h",pages,i,word);
    $fdisplay(out,"%012h",word);
   end
   pages=pages+1;
  end
  $fclose(out);
  // Reject oversized blocks, an old D1 frame, a partial mount and age wrap.
  for(i=0;i<4;i=i+1)begin
   op=i==1?8'hd1:(i==2?8'hf0:8'hf1);payload=i==0?4097:1;
   if(i==3)force dut.age=32'hffffffff;
   idx=0;start=1;@(negedge clk);start=0;while(!done)@(negedge clk);
   if(word!==48'hbad0bad0bad0)$fatal(1,"invalid command accepted");
   if(i==3)release dut.age;
  end
  $display("F01 PASS pages=%0d",pages);$finish;
 end
 initial #700000000 $fatal(1,"timeout");
endmodule
