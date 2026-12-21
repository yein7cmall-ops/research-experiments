`timescale 1ns/1ps
module test;
reg clk=0,rst=1,start=0;always #5 clk=~clk;
reg [7:0] op;reg [255:0] payload;reg [6:0] idx;wire done;wire [47:0] word;
learn dut(clk,rst,start,op,payload,32'h0,1'b0,idx,done,word);
integer fd,out,code,i,pages=0; reg [191:0] midway,finalstate;
initial begin
 fd=$fopen("commands.in","r");out=$fopen("sim.hex","w");if(!fd||!out)$fatal(1,"files");
 repeat(5)@(negedge clk);rst=0;
 while($fscanf(fd,"%h %h %d\n",op,payload,code)==3)begin
  if(code==2) payload=midway;
  if(code==3) payload=finalstate;
  for(i=0;i<128;i=i+1)begin
    idx=i;start=1;@(negedge clk);start=0;while(!done)@(negedge clk);
    if(^word===1'bx)$fatal(1,"unknown output page %0d word %0d",pages,i);
    if(code==1&&i<4)midway[48*i+:48]=word;
    if(op==8'ha4&&pages%31==2&&i<4)finalstate[48*i+:48]=word;
    $fdisplay(out,"%012h",word);
  end
  pages=pages+1;
 end
 $fclose(out);$display("B001 PASS pages=%0d",pages);$finish;end
 initial #10000000 $fatal(1,"timeout");
endmodule
